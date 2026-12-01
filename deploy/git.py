from deploy.config import DeployConfig, ExecutionError
from deploy.git_over_cdn.client import GitOverCdnClient, GithubReleaseSource
from deploy.logger import logger
from deploy.utils import *


class GitManager(DeployConfig):
    @cached_property
    def git(self):
        exe = self.filepath('GitExecutable')
        if os.path.exists(exe):
            return exe

        logger.warning(f'GitExecutable: {exe} does not exist, use `git` instead')
        return 'git'

    @staticmethod
    def remove(file):
        try:
            os.remove(file)
            logger.info(f'Removed file: {file}')
        except FileNotFoundError:
            logger.info(f'File not found: {file}')

    @cached_property
    def ssl_ca_bundle(self):
        """
        Local CA bundle that ships next to the toolkit, or None.

        A machine behind a TLS-inspecting proxy (antivirus, corporate gateway)
        receives a certificate signed by a local root. The CA store bundled with
        Git for Windows does not know that root, so `git fetch` dies with
        `unable to get local issuer certificate` - and an install that cannot
        fetch can never reach a newer build that would fix itself.

        The full package lets the user drop one PEM at `toolkit/ca-bundle.pem`,
        the same file `start_algs.bat` already exports as `REQUESTS_CA_BUNDLE`.
        Pointing git at it keeps verification on, instead of asking the user to
        turn it off.
        """
        path = os.path.abspath(os.path.join(self.root_filepath, 'toolkit', 'ca-bundle.pem'))
        return path if os.path.exists(path) else None

    def ensure_git_ca_bundle(self):
        """
        Export `GIT_SSL_CAINFO` for every git process started from here.

        `execute()` runs through `os.system` and the GitOverCdn client uses
        `subprocess.run` without an explicit env, so both inherit this one.
        A `GIT_SSL_CAINFO` the user already set wins: they may point it at a
        different bundle on purpose.
        """
        bundle = self.ssl_ca_bundle
        if not bundle or os.environ.get('GIT_SSL_CAINFO'):
            return
        os.environ['GIT_SSL_CAINFO'] = bundle
        logger.info(f'GIT_SSL_CAINFO={bundle}')

    def show_fetch_hint(self):
        """
        Explain the two ways out of a failed `git fetch`.

        The generic "check your deploy settings" message is useless here: the
        setting that matters is an environment variable or a certificate file,
        neither of which is in `config/deploy.yaml`.
        """
        logger.warning('git fetch failed. If the error above says "unable to get '
                       'local issuer certificate", the HTTPS traffic is being '
                       'intercepted by a proxy or antivirus whose root certificate '
                       'the bundled git does not trust. Either:')
        logger.warning('  1. Put the root certificate (PEM) at toolkit/ca-bundle.pem '
                       'and restart; or')
        logger.warning('  2. Set SSLVerify: false in config/deploy.yaml to skip '
                       'verification (less safe).')

    def git_repository_init(
            self, repo, source='origin', branch='master', proxy='', ssl_verify=True
    ):
        self.ensure_git_ca_bundle()
        logger.hr('Git Init', 1)
        if not self.execute(f'"{self.git}" init', allow_failure=True):
            self.remove('./.git/config')
            self.remove('./.git/index')
            self.remove('./.git/HEAD')
            self.execute(f'"{self.git}" init')

        logger.hr('Set Git Proxy', 1)
        if proxy:
            self.execute(f'"{self.git}" config --local http.proxy {proxy}')
            self.execute(f'"{self.git}" config --local https.proxy {proxy}')
        else:
            self.execute(f'"{self.git}" config --local --unset http.proxy', allow_failure=True)
            self.execute(f'"{self.git}" config --local --unset https.proxy', allow_failure=True)

        verify = 'true' if ssl_verify else 'false'
        self.execute(f'"{self.git}" config --local http.sslVerify {verify}')

        logger.hr('Set Git Repository', 1)
        if not self.execute(f'"{self.git}" remote set-url {source} {repo}', allow_failure=True):
            self.execute(f'"{self.git}" remote add {source} {repo}')

        logger.hr('Fetch Repository Branch', 1)
        try:
            self.execute(f'"{self.git}" fetch {source} {branch}')
        except ExecutionError:
            self.show_fetch_hint()
            raise

        logger.hr('Pull Repository Branch', 1)
        # Remove git lock
        for lock_file in [
            './.git/index.lock',
            './.git/HEAD.lock',
            './.git/refs/heads/master.lock',
        ]:
            if os.path.exists(lock_file):
                logger.info(f'Lock file {lock_file} exists, removing')
                os.remove(lock_file)
        self.execute(f'"{self.git}" reset --hard {source}/{branch}')
        self.execute(f'"{self.git}" pull --ff-only {source} {branch}')

        logger.hr('Show Version', 1)
        self.execute(f'"{self.git}" --no-pager log --no-merges -1')

    @property
    def goc_client(self):
        """AlGS pack client, reading the assets of our own GitHub Releases."""
        client = GitOverCdnClient(
            folder=self.root_filepath,
            release=GithubReleaseSource.from_repository(self.Repository),
            remote='origin',
            branch=self.Branch,
            git=self.git,
        )
        client.logger = logger
        return client

    def git_install(self, manual=False):
        logger.hr('Update AlGS', 0)

        if not (self.AutoUpdate or manual):
            logger.info('AutoUpdate is disabled, skip')
            return

        # Before anything talks to GitHub: the pack client and the fetch below
        # both need the local root certificate when TLS is intercepted.
        self.ensure_git_ca_bundle()

        # AlGS GitOverCdn packs (dev_tools/build_git_over_cdn.py) carry the git
        # objects added up to the last release, so a fresh install gets the
        # history without downloading it from GitHub. The fetch below still
        # runs: it follows `master`, which a release never does.
        if self.GitOverCdn:
            if self.goc_client.update():
                logger.info('GitOverCdn pack applied, fetching the rest from origin')
            else:
                logger.warning('GitOverCdn update failed, falling back to git fetch')

        self.git_repository_init(
            repo=self.Repository,
            source='origin',
            branch=self.Branch,
            proxy=self.GitProxy,
            ssl_verify=self.SSLVerify,
        )


if __name__ == '__main__':
    self = GitManager()
    self.show_config()
